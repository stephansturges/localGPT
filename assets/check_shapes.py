"""Run blender --background --factory-startup --python-exit-code 1 --python check_shapes.py"""

import json
import math
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy

root = Path(__file__).resolve().parent

sys.dont_write_bytecode = True
sys.path.insert(0, str(root))


def test():
    import build_scene

    with tempfile.TemporaryDirectory() as tmp:
        build_scene.output = Path(tmp)
        build_scene.options = {
            "mesh": {
                "adaptive_tessellation": True,
                "max_chord_error_mm": 0.2,
                "preserve_sharp_edges": True,
                "max_edge_mm": 40,
            }
        }

        def spec(name, shape, **opts):
            return dict(
                name=name, shape=shape, material="s", center=[len(parts) * 200, 0, 0], **opts
            )

        parts = []
        parts.append(
            spec(
                "loft",
                "loft",
                sections=[[-55, 0, 0, 80, 54], [-5, 5, 0, 60, 44], [55, 0, 0, 74, 60]],
                interpolate="bezier",
                fillets_mm=[10, 4, 8],
            )
        )
        parts.append(
            spec(
                "turn",
                "lathe",
                profile=[[0, -1], [0.55, -1], [0.95, -0.6], [0.5, 0.4], [0.88, 1], [0, 1]],
                interpolate="bezier",
                size=[70, 70, 100],
            )
        )
        parts.append(
            spec(
                "sweep",
                "sweep",
                path=[[0, 0, 0], [20, 15, 50], [55, 10, 75]],
                diameter_mm=6,
                interpolate="bezier",
            )
        )
        parts.append(
            spec(
                "twisted",
                "box",
                size=[20, 32, 100],
                deform={"twist_deg": 55, "bend_deg": 48, "taper": [1.2, 0.75]},
            )
        )
        parts.append(
            spec(
                "patch",
                "bezier_patch",
                grid=[
                    [[x * 30, y * 20, (x - 1.5) ** 2 * 4 + (y - 1.5) ** 2 * 2] for x in range(4)]
                    for y in range(4)
                ],
                thickness_mm=4,
            )
        )
        for op in ("union", "intersect", "subtract"):
            parts.append(
                spec(
                    op,
                    "box",
                    size=[60, 60, 60],
                    csg=[dict(op=op, shape="box", size=[30, 30, 30], center=[25, 0, 0])],
                )
            )
        parts.append(
            spec(
                "bore",
                "box",
                size=[70, 55, 50],
                csg=[dict(op="subtract", shape="cylinder", size=[26, 26, 80])],
            )
        )
        plan = dict(materials=dict(s=dict(group="metal.frame", rgb=[0.5, 0.5, 0.5])), parts=parts)
        build_scene.build(plan, ["metal.frame"], None)
        report = json.loads(Path(tmp, "construction.json").read_text())
        assert len(report["surfaces"]["sweep"]["centerline_m"]) > 3
        assert report["mesh_operations"]["loft"]["bezier_samples"] > 3
        assert report["mesh_operations"]["twisted"]["deform_slices"] > 1
        assert report["mesh_operations"]["patch"]["patch_grid"][0] > 2
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(Path(tmp) / "asset.glb"))
        vols = {}
        for obj in bpy.context.scene.objects:
            b = bmesh.new()
            b.from_mesh(obj.data)
            bmesh.ops.remove_doubles(b, verts=list(b.verts), dist=1e-7)
            assert all(e.is_manifold and e.is_contiguous for e in b.edges), obj.name
            assert all(e.calc_length() <= 0.040001 for e in b.edges), obj.name
            assert all(f.calc_area() > 1e-13 for f in b.faces), obj.name
            vols[obj.name] = round(1e9 * b.calc_volume(signed=True))
            assert vols[obj.name] > 0, obj.name
            b.free()
        assert len(vols) == len(parts)
        for op, expected in [("union", 225000), ("intersect", 18000), ("subtract", 198000)]:
            assert abs(vols[op] - expected) < 2, (op, vols[op])
        assert abs(vols["bore"] - (70 * 55 - 13**2 * math.pi) * 50) < 1100
        print(
            "PASS spline lathe, sweep and filleted loft, CSG, patch, deformation, remeshing, GLB reimport",
            vols,
        )
        build_scene.options = {
            "mesh": {"adaptive_tessellation": True, "preserve_sharp_edges": True},
            "min_triangle_height_mm": 10,
        }

        def sliver(identifier, protect):
            # Two nearly collinear triangles on an otherwise regular pyramid.
            m = bpy.data.meshes.new(identifier)
            m.from_pydata(
                [(0, 0, 0), (0.5, -0.001, 0), (1, 0, 0), (0.2, 0.7, 0), (0.5, 0.2, -0.4)],
                [],
                [(0, 1, 2), (0, 2, 3), (1, 0, 4), (2, 1, 4), (3, 2, 4), (0, 3, 4)],
            )
            m.update()
            obj = bpy.data.objects.new(identifier, m)
            obj["template"] = identifier
            if protect:
                b = bmesh.new()
                b.from_mesh(m)
                for e in b.edges:
                    if {v.index for v in e.verts} == {0, 2}:
                        e.smooth = False
                b.to_mesh(m)
                b.free()
            build_scene._retessellate([obj])
            return {tuple(sorted(e.vertices)) for e in m.edges}

        assert (1, 3) in sliver("open", False)
        assert (0, 2) in sliver("locked", True)
        print("PASS coplanar sliver reduction and sharp-edge protection")
        mat = bpy.data.materials.new("test")
        for bad, why in [
            (dict(parts[0], fillets_mm=[30, 8, 7]), "Fillet radius"),
            (dict(parts[4], grid=[[[0, 0, 0]] * 4] * 4), "Degenerate patch tangents"),
            (dict(parts[3], deform={"bend_deg": 185}), "Excessive deformation"),
            (
                dict(
                    parts[5],
                    csg=[dict(op="intersect", shape="box", size=[20, 20, 20], center=[80, 0, 0])],
                ),
                "Empty or over-budget",
            ),
            (
                dict(parts[5], csg=[dict(op="subtract", shape="box", size=[20, 20, 20], csg=[])]),
                "Unknown Boolean tool fields",
            ),
        ]:
            try:
                build_scene.geometry(bad, mat)
            except ValueError as exc:
                assert why in str(exc), str(exc)
            else:
                raise AssertionError(why)
        print(
            "PASS invalid fillet, folded control net, excessive bend, empty intersection and nested tools rejected"
        )


test()
